import copy, hashlib, io, json, plistlib, struct, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
import sync

BUNDLE = "com.xiaozhu.pvzhv"

def fixture(version="0.32.0.0", build="20261230.1", bundle=BUNDLE):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        info = dict(CFBundleIdentifier=bundle,CFBundleShortVersionString=version,
                    CFBundleVersion=build,MinimumOSVersion="15.0",CFBundlePackageType="APPL",
                    CFBundleExecutable="Stub",CFBundleSupportedPlatforms=["iPhoneOS"],UIDeviceFamily=[1,2])
        z.writestr("Payload/Stub.app/Info.plist",plistlib.dumps(info,fmt=plistlib.FMT_BINARY))
        z.writestr("Payload/Stub.app/Stub",struct.pack("<8I",0xfeedfacf,0x100000c,0,2,1,24,0,0)
                   +struct.pack("<IIQQ",0x80000028,24,56,0)+bytes(16))
    buf=data.getvalue()
    name="PVZHybrid-ios-0.32-release-20261230.1-unsigned.ipa"
    url="https://github.com/Dey410/PvZ-Hybrid-For-iOS/releases/download/v0.32/"+name
    asset=dict(name=name,state="uploaded",digest="sha256:"+hashlib.sha256(buf).hexdigest(),
               size=len(buf),browser_download_url=url)
    return dict(tag_name="v0.32",draft=False,prerelease=False,assets=[asset],
                published_at="2026-12-30T00:00:00Z",body="Synthetic"),buf

class SourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.rel,self.buf=fixture()
        self.meta=sync.candidate(BUNDLE,self.rel)
        self.prev=dict(version="0.31.0.0",minimum="15.0",notes="Fixture",asset=dict(
            tag="v0.31",build="20261023.1",date="2026-10-23",sha256="0"*64,size=123,
            downloadURL="https://github.com/Dey410/PvZ-Hybrid-For-iOS/releases/download/v0.31/PVZHybrid-ios-0.31-release-20261023.1-unsigned.ipa"))
        sync.save(self.root,{BUNDLE:[self.prev]})

    def test_numeric_and_identity(self):
        self.assertGreater(sync.number("1.10"),sync.number("1.9"))
        self.assertEqual(sync.number("0.31"),sync.number("0.31.0.0"))
        self.assertTrue(sync.same_app(BUNDLE+".ABC1234567",BUNDLE))
        self.assertFalse(sync.same_app(BUNDLE+".widgets",BUNDLE))
        with self.assertRaises(ValueError): sync.number("1.2b")

    def test_update_and_idempotence(self):
        with patch("sync.latest",return_value=self.rel), patch("sync.get",return_value=io.BytesIO(self.buf)) as get:
            sync.run(self.root,True)
            sync.run(self.root,True)
            get.assert_called_once_with(self.meta["downloadURL"])
        app=json.loads((self.root/"source.json").read_text(encoding="utf-8"))["apps"][0]
        self.assertEqual([x["version"] for x in app["versions"]],["0.32.0.0","0.31.0.0"])
        self.assertEqual(app["versions"][0]["localizedDescription"],"Synthetic")

    def test_reject_bad_inputs_without_changes(self):
        before={p.name:p.read_bytes() for p in self.root.iterdir()}
        cases=[fixture(bundle="wrong"),fixture(version="0.30"),fixture(build="1"),
               (self.rel,self.buf[:-1]),(self.rel,bytes(len(self.buf)))]
        for change in ({"assets":[]},{"assets":self.rel["assets"]*2},{"tag_name":"v0.30"},{"prerelease":True}):
            cases.append(({**self.rel,**change},self.buf))
        for change in ({"browser_download_url":"https://example.org/a.ipa"},{"digest":None},{"state":"open"}):
            rel=copy.deepcopy(self.rel)
            rel["assets"][0].update(change)
            cases.append((rel,self.buf))
        for release,data in cases:
            with patch("sync.latest",return_value=release), patch("sync.get",return_value=io.BytesIO(data)):
                with self.assertRaises(ValueError): sync.run(self.root,True)
            self.assertEqual(before,{p.name:p.read_bytes() for p in self.root.iterdir()})
        with patch("sync.latest",return_value=self.rel),patch("sync.get",side_effect=TimeoutError):
            with self.assertRaises(TimeoutError): sync.run(self.root,True)
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.root.iterdir()})

    def test_no_downgrade(self):
        for version in ("0.32","0.33"):
            prev=dict(self.prev,version=version)
            with self.assertRaises(ValueError): sync.advance(BUNDLE,[prev],self.rel)
        altered=dict(self.prev,asset=dict(self.prev["asset"],build="20270101.1"))
        with self.assertRaises(ValueError): sync.advance(BUNDLE,[altered],self.rel)

    def test_vendor_uses_binary_metadata(self):
        url="https://eliteres.fanruan.com/office/2026/10/24/212738ce-9417-4e89-9cc2-8e5580b497c7.ipa"
        item=dict(platform="ios",status="available",channel="IOS自签",download_url=url,
                  metadata={"download_url":url},updated_at="2026-10-24T08:37:15Z",
                  version="v0.1.2.6",body="test")
        index=dict(object="site.app_downloads",items=[item])
        path=self.root/"fixture.ipa"
        path.write_bytes(fixture("1.0.26","60",sync.KANJU)[1])
        h=[]
        self.assertTrue(sync.kanju(h,index,path))
        self.assertEqual(h[0]["version"],"1.0.26")
        self.assertFalse(sync.kanju(h,index,path))
        path.write_bytes(fixture("1.0.27","61",sync.KANJU)[1])
        with self.assertRaises(ValueError): sync.kanju(h,index,path)
        item["download_url"]=item["metadata"]["download_url"]="https://example.org/a.ipa"
        with self.assertRaises(ValueError): sync.kanju(h,index,path)
        self.assertEqual(len(h),1)

    def test_vendor_requests_json_without_github_credentials(self):
        with patch.dict(sync.os.environ, GITHUB_TOKEN="dummy"), patch("sync.urllib.request.urlopen") as open_url:
            open_url.return_value.status = 200
            open_url.return_value.url = sync.INDEX
            sync.get(sync.INDEX)
            req = open_url.call_args.args[0]
            self.assertEqual(req.get_header("Accept"), "application/json")
            self.assertFalse(req.has_header("Authorization"))
            open_url.return_value.url = "https://example.org/fake"
            with self.assertRaises(ValueError):
                sync.get(sync.INDEX)

    def test_independent_check_only_for_the_exact_recent_pin(self):
        now = 1800000000
        h = [self.prev]
        pin = self.prev["asset"]["sha256"]
        self.assertTrue(sync.recent_kanju_check(h, f"{now-1} {pin}", now))
        for value in ("", "broken", f"{now-21601} {pin}", f"{now+1} {pin}", f"{now} wrong"):
            self.assertFalse(sync.recent_kanju_check(h, value, now))

    def test_require_matching_official_fallback_listings(self):
        def listing(version):
            return io.BytesIO(json.dumps(dict(object="site.app_downloads", items=[
                dict(platform="ios", status="available", channel="IOS自签", version=version)
            ])).encode())
        denied = sync.urllib.error.HTTPError(sync.INDEX,403,"Forbidden",{},None)
        with patch("sync.get", side_effect=[denied,listing("a"),listing("a")]) as fetch:
            self.assertEqual(sync.kanju_listing(sync.kanju_index())["version"],"a")
            self.assertEqual(tuple(c.args[0] for c in fetch.call_args_list),sync.INDEXES)
        with patch("sync.get", side_effect=[denied,listing("a"),listing("b")]):
            with self.assertRaises(ValueError): sync.kanju_index()
        with patch("sync.get", side_effect=[io.BytesIO(b"bad json")]):
            with self.assertRaises(ValueError): sync.kanju_index()

if __name__=="__main__":
    unittest.main()
